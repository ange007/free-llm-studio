"""`rigcore/common/filestore.py` is the ONLY low-level file primitive, and every copy an install places is that file, byte for byte.

Hosts 104 (gateway) and 105 (app host) and the canvas hooks mount have no rigcore, so `gateway_store` and `envfile` import
`filestore` by bare name from a copy beside them. `devtools-stacks/rig-core/shared-copies.json` names every place an install puts
a copy; this test fails when a copy in the repo differs, when an installer takes it from another file, and when the two
modules grow a primitive of their own again.
"""
import ast
import hashlib
import json
import os
import sys

import conftest

SOURCE = "core/lib/filestore.py"                                         # the core's file; rigcore keeps a checked copy of it (RIGCORE_COPY)
RIGCORE_COPY = "devtools-stacks/rig-core/rigcore/common/filestore.py"      # `rigcore.common.filestore`, imported by name all over the package
REGISTRY = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "shared-copies.json")


def _text(rel):
    with open(os.path.join(conftest.REPO_ROOT, rel), encoding="utf-8") as handle:
        return handle.read()


def _md5(rel):
    with open(os.path.join(conftest.REPO_ROOT, rel), "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def _registry():
    with open(REGISTRY, encoding="utf-8") as handle:
        return json.load(handle)["filestore.py"]


def test_the_registry_names_the_source_and_a_copy_on_every_host_without_rigcore():
    entry = _registry()
    assert entry["source"] == SOURCE and os.path.isfile(os.path.join(conftest.REPO_ROOT, SOURCE))
    assert {"109", "104", "105", "canvas-hooks"} <= set(entry["copies"])
    for host, places in entry["copies"].items():
        assert places and all(place.startswith("/") and place.endswith("/filestore.py") for place in places), host


def test_no_other_filestore_in_the_repo_differs_from_the_source():
    seen = []
    for here, dirs, files in (hit for root in ("devtools-stacks", "core") for hit in os.walk(os.path.join(conftest.REPO_ROOT, root))):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
        seen += [os.path.relpath(os.path.join(here, n), conftest.REPO_ROOT).replace(os.sep, "/")
                 for n in files if n == "filestore.py"]
    assert SOURCE in seen and RIGCORE_COPY in seen
    assert [rel for rel in seen if rel != SOURCE and _md5(rel) != _md5(SOURCE)] == []


def test_the_hook_installer_copies_the_source_to_the_registered_place():
    text = _text("devtools-stacks/host-scripts/oh-provision")
    assert "$CORE_DIR/lib/filestore.py" in text
    assert _registry()["copies"]["canvas-hooks"][0] in text


def test_filestore_is_standard_library_only_and_runs_nothing_at_import():
    tree = ast.parse(_text(SOURCE))
    stdlib = set(sys.stdlib_module_names)
    top = [node for node in ast.walk(tree) if not any(node in ast.walk(fn) for fn in tree.body
                                                       if isinstance(fn, ast.FunctionDef))]   # an import inside a function is lazy
    for node in top:
        if isinstance(node, ast.Import):
            assert all(alias.name.split(".")[0] in stdlib for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module.split(".")[0] in stdlib
    for node in tree.body:                                   # imports, constants, definitions: no call, no I/O
        assert isinstance(node, (ast.Import, ast.ImportFrom, ast.Try, ast.FunctionDef, ast.ClassDef, ast.Assign,
                                 ast.Expr)), ast.dump(node)[:80]
        if isinstance(node, ast.Assign):
            assert not any(isinstance(sub, ast.Call) for sub in ast.walk(node.value)), ast.dump(node)[:80]


def test_gateway_store_and_envfile_import_it_and_keep_no_primitive_of_their_own():
    for rel in ("core/litellm/gateway_store.py", "core/lib/envfile.py"):
        text = _text(rel)
        assert "import filestore as _fs" in text, rel
        # both are core-bound and have no rigcore to fall back on (design W9): the copy beside them, or in $FREE_LLM_LIB
        assert "rigcore" not in text, rel
        for banned in ("import fcntl", "import tempfile", "mkstemp", "os.replace", "os.rename", "fsync", "install_atomically"):
            assert banned not in text, "%s keeps its own primitive: %s" % (rel, banned)


# ---- every host script that imports a shared module by bare name has that module (and what it imports) on its host ----

# (folder of the repo, the host its scripts run on). core/litellm is the gateway's tools (104); the rig's own tools beside its records are
# devtools-stacks/litellm (also 104); core/lib holds the shared libraries themselves.
_HOST_OF = (("devtools-stacks/host-scripts", "109"), ("core/litellm", "104"), ("devtools-stacks/litellm", "104"),
            ("devtools-stacks/app-host-scripts", "105"), ("devtools-stacks/canvas-workspace", "canvas-hooks"))
# canvas-workspace holds the hook scripts (they run from the canvas hooks directory) and, besides them, scripts that oh-provision
# installs into /usr/local/bin on 109 - those find the 109 libs, not the hooks directory.
_HOST_OF_FILE = {("canvas-workspace", "oh-model-bench"): "109"}


def _all_registry():
    with open(REGISTRY, encoding="utf-8") as handle:
        return json.load(handle)


def test_every_registered_copy_is_the_one_source_file_and_its_imports_sit_beside_it():
    registry = _all_registry()
    for name, entry in registry.items():
        assert os.path.isfile(os.path.join(conftest.REPO_ROOT, entry["source"])), name
        for host, places in entry["copies"].items():
            assert places and all(p.startswith("/") and p.endswith("/" + name) for p in places), (name, host)
            for needed in entry.get("imports", []):
                beside = {os.path.dirname(p) for p in registry[needed]["copies"].get(host, [])}
                assert {os.path.dirname(p) for p in places} <= beside, "%s on %s has no %s beside it" % (name, host, needed)


def test_a_host_script_with_an_unguarded_bare_import_of_a_shared_module_finds_it_on_its_host():
    registry = _all_registry()
    shared = {name[:-3]: name for name in registry}
    seen = []
    for path, host in _HOST_OF:
        folder = path.rsplit("/", 1)[-1]
        base = os.path.join(conftest.REPO_ROOT, *path.split("/"))
        for name in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, name)):
                continue
            try:
                tree = ast.parse(_text("/".join((path, name))))
            except (SyntaxError, UnicodeDecodeError, ValueError):
                continue                                         # a shell script, not python
            for node in tree.body:                               # top level only: an import in try/except has a fallback
                if isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods = [node.module]
                else:
                    mods = []
                for mod in mods:
                    if mod in shared and name != shared[mod]:
                        seen.append((folder, name, mod))
                        where = _HOST_OF_FILE.get((folder, name), host)
                        assert where in registry[shared[mod]]["copies"], \
                            "%s/%s imports %s but shared-copies.json lists no copy for host %s" % (folder, name, mod, where)
    assert ("app-host-scripts", "sk-traefik-route.py", "rigconf") in seen
