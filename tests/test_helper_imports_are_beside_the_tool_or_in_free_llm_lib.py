"""The gateway tools find their stdlib helpers beside themselves or in `$FREE_LLM_LIB`, and nowhere else.

docs/research/2026-10-18-core-as-a-dependency-design.md, W9. `gateway_store`, `provider-apply`, `model-setup` and `modelplan-install`
import `filestore`, `envfile` and `pkginstall` by bare name. They used to fall back on `rigcore.common.filestore` and on paths into this
repo (`../host-scripts`, `../rig-core`); a tool that leaves for the core has no such tree. Each test here runs the tool in a fresh interpreter
that CAN import rigcore (this checkout's `rig-core/` is on PYTHONPATH) and then fails when rigcore is touched: so a helper that is found
nowhere is an ImportError, never a silent hop into rigcore.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

import conftest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the rigcore-only directory is a symlink: the gateway is Linux")

LITELLM = conftest.GATEWAY_DIR
HELPERS = {
    "filestore": os.path.join(conftest.GATEWAY_LIB, "filestore.py"),
    "envfile": os.path.join(conftest.GATEWAY_LIB, "envfile.py"),
    "pkginstall": os.path.join(conftest.GATEWAY_LIB, "pkginstall.py"),
    "identity": os.path.join(conftest.GATEWAY_LIB, "identity.py"),            # provider_map imports it (core C3)
}
RIGCORE_ROOT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core")

# tool -> (the files of litellm/ the tool needs beside it that are not helpers, the helpers it needs)
TOOLS = {
    "gateway_store.py": ((), ("filestore",)),
    "provider-apply": (("lane_policy.py", "provider_map.py", "gateway_store.py"), ("envfile", "filestore", "identity")),
    "model-setup": (("lane_policy.py", "provider_map.py", "gateway_store.py"), ("envfile", "filestore", "identity")),
    "modelplan-install": ((), ("pkginstall", "filestore")),
}

PROBE = r'''
import importlib.machinery, importlib.util, json, os, sys
# No helper of a test host's site-packages, or of its /usr/local/lib (109 keeps the stores' copies there), answers for the lookup.
sys.path[:] = [p for p in sys.path if "packages" not in p and p.rstrip("/") != "/usr/local/lib"]
path, name = sys.argv[1], sys.argv[2]
out = {}
try:
    loader = importlib.machinery.SourceFileLoader(name, path)
    loader.exec_module(importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader)))
except ImportError as error:
    out["error"] = str(error)
for helper in ("filestore", "envfile", "pkginstall", "identity"):
    module = sys.modules.get(helper)
    if module is not None:
        out[helper] = os.path.dirname(os.path.abspath(module.__file__))
out["rigcore"] = [m for m in sys.modules if m == "rigcore" or m.startswith("rigcore.")]
print(json.dumps(out))
'''


def _dir(tmp_path, name):
    path = tmp_path / name
    path.mkdir()
    return path


def _put(folder, tool, with_helpers):
    needs, helpers = TOOLS[tool]
    for name in (tool,) + needs:
        shutil.copy(conftest.gateway_file(name), str(folder))
    if with_helpers:
        for helper in HELPERS:
            shutil.copy(HELPERS[helper], str(folder))


def _rigcore_path(tmp_path):
    """A directory holding ONLY the `rigcore` package, so `import rigcore` works and nothing else of rig-core/ (pkginstall.py) is importable."""
    path = tmp_path / "rigpath"
    if not path.exists():
        path.mkdir()
        os.symlink(os.path.join(RIGCORE_ROOT, "rigcore"), str(path / "rigcore"))
    return path


def _run(tmp_path, tool, tool_dir, lib):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONSAFEPATH", "PYTHONHOME")}
    env.update(PYTHONPATH=str(_rigcore_path(tmp_path)), FREE_LLM_LIB=str(lib), PYTHONDONTWRITEBYTECODE="1")
    done = subprocess.run([sys.executable, "-c", PROBE, str(tool_dir / tool), "tool_under_test"], env=env, cwd=str(_dir(tmp_path, "cwd")),
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def _same(a, b):
    return os.path.realpath(a) == os.path.realpath(str(b))


def test_the_probe_can_import_rigcore_so_a_miss_would_show(tmp_path):
    """The negative test below means something only while rigcore IS importable in the interpreter it runs."""
    env = dict(os.environ, PYTHONPATH=str(_rigcore_path(tmp_path)))
    done = subprocess.run([sys.executable, "-c", "import rigcore.common.filestore as f; print(f.__file__)"], env=env,
                          cwd=str(_dir(tmp_path, "cwd")), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.strip().endswith("filestore.py"), done.stderr


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_a_helper_beside_the_tool_is_the_one_imported(tmp_path, tool):
    folder, lib = _dir(tmp_path, "tool"), _dir(tmp_path, "lib")
    _put(folder, tool, with_helpers=True)
    got = _run(tmp_path, tool, folder, lib)
    assert "error" not in got, got
    assert got["rigcore"] == []
    for helper in TOOLS[tool][1]:
        assert _same(got[helper], folder), (helper, got)


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_with_none_beside_the_tool_the_helper_is_in_free_llm_lib(tmp_path, tool):
    folder, lib = _dir(tmp_path, "tool"), _dir(tmp_path, "lib")
    _put(folder, tool, with_helpers=False)
    _put(lib, tool, with_helpers=True)
    for name in [tool] + list(TOOLS[tool][0]):
        os.remove(str(lib / name))                       # the lib holds the helpers only, as /usr/local/lib/free-llm does
    got = _run(tmp_path, tool, folder, lib)
    assert "error" not in got, got
    assert got["rigcore"] == []
    for helper in TOOLS[tool][1]:
        assert _same(got[helper], lib), (helper, got)


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_the_helper_beside_the_tool_wins_over_the_one_in_free_llm_lib(tmp_path, tool):
    folder, lib = _dir(tmp_path, "tool"), _dir(tmp_path, "lib")
    _put(folder, tool, with_helpers=True)
    for helper in HELPERS:
        shutil.copy(HELPERS[helper], str(lib))
    got = _run(tmp_path, tool, folder, lib)
    assert "error" not in got and got["rigcore"] == [], got
    for helper in TOOLS[tool][1]:
        assert _same(got[helper], folder), (helper, got)


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_a_helper_found_nowhere_is_an_import_error_not_a_hop_into_rigcore(tmp_path, tool):
    """rigcore is importable here (PYTHONPATH), and so is the old `../rig-core` layout of a repo checkout: neither may answer."""
    folder, lib = _dir(tmp_path, "tool"), _dir(tmp_path, "lib")
    _put(folder, tool, with_helpers=False)
    got = _run(tmp_path, tool, folder, lib)
    assert "error" in got and "No module named" in got["error"], got
    assert got["rigcore"] == [], "the tool reached into rigcore: %s" % got["rigcore"]


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_no_tool_names_rigcore_or_a_repo_path_to_find_a_helper(tool):
    with open(conftest.gateway_file(tool), encoding="utf-8") as fh:
        text = fh.read()
    for needle in ("rigcore", "rig-core", "host-scripts", "rigconf"):
        assert needle not in text, (tool, needle)
