"""validate: a tsconfig the checker could not READ (TS5083 / TS6053) is "not checked", never the room's FAIL.

Measured 2026-11-05 (pie-js branch 520e0043, head 14a612ef, room 06e812e0): the merge gate's validate said `Cannot read file
'/components/pie-js/packages/element/tsconfig.json'` and then failed rail.test.ts on `HTMLElement`, `document`, `@pie-js/core` - all of them
cascades of the sibling tsconfig.test.json losing the options its `extends` should have given. The same files passed in the room's own validate and in
two runs on the same tree afterwards: the read failed once, under the gate. The helper now reads the config once more after a pause and, when it
still cannot be read, answers `unchecked` (sk-validate prints REFUSED, which is reported and never counted as the room's error).
Fixture: tsconfig.test.json whose `extends` names a file that is not there, as the container saw the real one. Needs node and typescript."""
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402
from test_validate_ts_scope_errors_are_not_code_errors import HELPER, _typescript, _write  # noqa: E402

SK_VALIDATE = conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts/sk-validate.py"


def _run(tmp_path, extends):
    ts = _typescript()
    if not ts or not shutil.which("node"):
        pytest.skip("no node / typescript on this host")
    proj = tmp_path / "proj"
    (proj / "node_modules").mkdir(parents=True)
    os.symlink(ts, proj / "node_modules" / "typescript")
    opts = {"strict": True, "noEmit": True, "module": "esnext", "target": "es2022", "moduleResolution": "bundler", "skipLibCheck": True,
            "lib": ["es2022", "dom"]}
    _write(proj / "pkg/base-tsconfig.json", json.dumps({"compilerOptions": opts}))
    _write(proj / "pkg/tsconfig.json", json.dumps({"extends": "./base-tsconfig.json", "include": ["src/**/*.ts"], "exclude": ["src/**/*.test.ts"]}))
    _write(proj / "pkg/tsconfig.test.json", json.dumps({"extends": extends, "include": ["src/**/*.ts"], "exclude": []}))
    _write(proj / "pkg/src/a.ts", "export const a: number = 1\n")
    spec = proj / "pkg/src/a.test.ts"
    _write(spec, "export const el: HTMLElement | null = document.body\n")
    req = {"root": str(proj), "groups": [{"tsconfig": str(proj / "pkg/tsconfig.json"), "files": [str(spec)], "vue": False}]}
    got = subprocess.run(["node", HELPER], env=dict(os.environ, SKV_SPEC=json.dumps(req)), capture_output=True, text=True, timeout=120)
    return next(json.loads(ln) for ln in got.stdout.splitlines() if ln.startswith("{") and '"file"' in ln), got


def test_a_config_that_cannot_be_read_is_unchecked_not_a_cascade_of_fails(tmp_path):
    row, got = _run(tmp_path, ["./tsconfig.json", "./tsconfig.gone.json"])
    assert row["status"] == "unchecked", (row, got.stderr)
    assert row["errors"] == [] and "could not be read" in row["note"]


def test_a_config_that_reads_is_checked_as_before(tmp_path):
    row, got = _run(tmp_path, ["./tsconfig.json", "./base-tsconfig.json"])
    assert row["status"] == "ok", (row, got.stderr)


def test_sk_validate_prints_the_unchecked_answer_as_refused_and_counts_it():
    src = open(SK_VALIDATE, encoding="utf-8").read()
    assert 'o.get("status") == "unchecked"' in src and '"REFUSED %s: %s" % (rel_of(f)' in src and "refused += 1" in src
    cjs = open(HELPER, encoding="utf-8").read()
    assert "UNREADABLE_CODES = new Set([5083, 6053])" in cjs and "parseConfigSteady" in cjs
