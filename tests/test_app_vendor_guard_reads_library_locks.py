"""rig-apphost-2026-11-10-a-librarys-canonical-node-modules-that-drifted-from-its-lock-is-told.

VM 105, 2026-11-10: vue-block-builder's canonical node_modules (installed 2026-09-02) lacked a package its lock had needed since 2026-10-22 (an
owner commit, no merge notice), so every application whose node tests read that install ran red with no failing test named. The guard now reads
every library (components/<name>, libs/<name>) that keeps a node_modules of its own the way it reads an application: package-lock.json against
node_modules/.package-lock.json. It tells once per lock and repairs nothing. A library with no install of its own (read from its volume, which
`nodedeps` keeps fresh) says nothing."""
import json
import os

import conftest

GUARD = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "app-vendor-guard")
VERBS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run-verbs.sh")


def _guard():
    return conftest._load_module_from_path(GUARD, "app_vendor_guard", {})


def _put(path, data):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as handle:
        handle.write(data if isinstance(data, str) else json.dumps(data))


def _library(root, group, name, locked, installed):
    """A library checkout: a lock naming `locked` {package: version}; a node_modules holding `installed` (None: no node_modules at all)."""
    tree = os.path.join(str(root), group, name)
    _put(os.path.join(tree, "package.json"), {"name": name})
    _put(os.path.join(tree, "package-lock.json"), {"packages": dict({"": {"name": name}}, **{"node_modules/" + k: {"version": v} for k, v in locked.items()})})
    if installed is not None:
        _put(os.path.join(tree, "node_modules", ".package-lock.json"),
             {"packages": {"node_modules/" + k: {"version": v} for k, v in installed.items()}})
        _put(os.path.join(tree, "node_modules", "marker", "package.json"), {})
    return tree


def test_check_names_a_library_whose_install_lacks_a_package_its_lock_names(tmp_path, monkeypatch, capsys):
    _library(tmp_path, "components", "behind", {"vue": "3.4.0", "@acme/plugin-vue": "5.2.0"}, {"vue": "3.4.0"})
    _library(tmp_path, "libs", "level", {"vue": "3.4.0"}, {"vue": "3.4.0", "extra": "1.0.0"})
    _library(tmp_path, "components", "bare", {"vue": "3.4.0"}, None)
    module = _guard()
    monkeypatch.setattr(module, "projects_root", lambda: str(tmp_path))
    monkeypatch.setattr(module, "STACKS_DIR", str(tmp_path / "no-stacks"))
    assert module.main(["check"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert [l for l in lines if l.startswith("components/behind")] and "@acme/plugin-vue is locked at 5.2.0 but not installed" in " ".join(lines)
    assert [l for l in lines if l.startswith("libs/level")] and "in step with its locks" in [l for l in lines if l.startswith("libs/level")][0], \
        "a package installed and no longer locked is not drift"
    assert not [l for l in lines if "bare" in l], "a library that keeps no node_modules of its own says nothing"
    assert module.main(["check", "behind"]) == 1 and module.main(["check", "level"]) == 0


def test_a_library_with_an_install_of_its_own_is_found_and_one_with_none_is_not(tmp_path):
    _library(tmp_path, "components", "has", {"vue": "3.4.0"}, {"vue": "3.4.0"})
    _library(tmp_path, "components", "none", {"vue": "3.4.0"}, None)
    _put(tmp_path / "libs" / "nolock" / "package.json", {})
    assert sorted(_guard().libraries(str(tmp_path))) == ["components/has"]


def test_a_library_drift_is_told_once_per_lock_with_the_repair_and_never_repaired(tmp_path):
    tree = _library(tmp_path, "components", "behind", {"vue": "3.4.0", "@acme/plugin-vue": "5.2.0"}, {"vue": "3.4.0"})
    module = _guard()
    sent = []
    state, wrong = module.tick(str(tmp_path), {}, 1000.0, lambda message, critical, kind: sent.append((message, kind)),
                               run_cmd=lambda *a, **k: (1, ""), stacks_dir=str(tmp_path / "no-stacks"))
    assert wrong == 1 and len(sent) == 1 and sent[0][1] == "app-vendor-guard:library:components/behind"
    assert "sk-run install behind tree" in sent[0][0] and "@acme/plugin-vue" in sent[0][0]
    state, _wrong = module.tick(str(tmp_path), state, 2000.0, lambda *a: sent.append(a), run_cmd=lambda *a, **k: (1, ""), stacks_dir=str(tmp_path / "no-stacks"))
    assert len(sent) == 1, "the same lock is not told twice"
    _put(os.path.join(tree, "package-lock.json"), {"packages": {"node_modules/vue": {"version": "3.5.0"}}})
    module.tick(str(tmp_path), state, 3000.0, lambda message, critical, kind: sent.append((message, kind)), run_cmd=lambda *a, **k: (1, ""), stacks_dir=str(tmp_path / "no-stacks"))
    assert len(sent) == 2, "a changed lock is told again"
    _put(os.path.join(tree, "node_modules", ".package-lock.json"), {"packages": {"node_modules/vue": {"version": "3.5.0"}}})
    state, wrong = module.tick(str(tmp_path), state, 4000.0, lambda *a: sent.append(a), run_cmd=lambda *a, **k: (1, ""), stacks_dir=str(tmp_path / "no-stacks"))
    assert wrong == 0 and "components/behind" not in state["libs"] and len(sent) == 2, "installed again: nothing to tell, the record is cleared"


def test_the_library_install_verb_stamps_the_lock_it_installed_from():
    with open(VERBS, encoding="utf-8") as handle:
        text = handle.read()
    assert "node_modules/.sk-lock-sha; exit $rc'" in text and '[ "$rc" -ne 0 ] ||' in text, "the canonical checkout's own install records its lock as the volume does"
