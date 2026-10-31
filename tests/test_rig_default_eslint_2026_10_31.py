"""rig-gate-2026-10-31-js-without-its-own-eslint-gets-no-lint: 21 of the 28 projects the rooms work in ship no ESLint config, so `sk-run
lint` runs the rig's (sk_riglint, rig-eslint-default.mjs) there and the gate keeps only what the branch added. Tuned live on 2026-10-31:
pie-js 25 files and vue-image-crop 4 files clean, JQueryFormStyler-Modern 13 files 103 old findings (a concatenated jQuery build)."""
import json
import os
import re
import sys

import conftest

import rigcore.gate.validate as validate

SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
sys.path.insert(0, SCRIPTS)
import sk_riglint  # noqa: E402


def _lib(tmp_path, built=True):
    base = tmp_path / "rig-lint" / "eslint"
    (base / "node_modules" / "eslint" / "bin").mkdir(parents=True)
    if built:
        (base / "node_modules" / "eslint" / "bin" / "eslint.js").write_text("")
    (base / "rig-eslint-default.mjs").write_text("export default []")
    return str(tmp_path / "rig-lint")


def test_default_eslint_runs_only_without_a_project_config(tmp_path):
    lib = _lib(tmp_path)
    cmd = sk_riglint.eslint_default(None, "lint", lib=lib)
    assert cmd == "node /rig-lint/eslint/node_modules/eslint/bin/eslint.js --no-config-lookup -c /rig-lint/eslint/rig-eslint-default.mjs"
    assert sk_riglint.eslint_default("/p/eslint.config.js", "lint", lib=lib) == ""      # the project's own wins
    assert sk_riglint.eslint_default(None, "fix", lib=lib) == ""                         # never a fixer
    other = tmp_path / "other"
    other.mkdir()
    assert sk_riglint.eslint_default(None, "lint", lib=_lib(other, built=False)) == ""   # npm ci has not run yet


def test_default_eslint_json_becomes_warn_lines_tagged_rig():
    src = open(os.path.join(SCRIPTS, "sk-validate.py"), encoding="utf-8").read()
    assert "rig_eslint = sk_riglint.eslint_default(cfg, MODE)" in src
    assert 'prefix = (checker + ": ") if rig_eslint else ""' in src
    assert "str(m.get(\"message\", \"\")).startswith(sk_riglint.UNKNOWN_RULE)" in src
    assert "extra_mounts=[(sk_riglint.LIB, sk_riglint.MOUNT)] if rig_eslint else ()" in src
    assert sk_riglint.ESLINT_TAG + ":" in validate.RIG_DEFAULT_TAGS


def test_the_pinned_packages_are_what_the_lock_and_the_config_use():
    pkg = json.load(open(os.path.join(SCRIPTS, "rig-eslint-package.json"), encoding="utf-8"))["dependencies"]
    lock = json.load(open(os.path.join(SCRIPTS, "rig-eslint-package-lock.json"), encoding="utf-8"))["packages"]
    assert lock[""]["dependencies"] == pkg
    for name, version in pkg.items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), (name, version)                 # exact pins, no ranges
        assert lock["node_modules/" + name]["version"] == version
    config = open(os.path.join(SCRIPTS, "rig-eslint-default.mjs"), encoding="utf-8").read()
    for imported in re.findall(r'^import \w+ from "([^"]+)";', config, re.M):
        assert imported in pkg, imported
