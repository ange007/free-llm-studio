"""validate: a TS config-scope error (TS6059 rootDir, TS6307 file list) on a file no tsconfig covers is not a code error.

Measured 2026-11-04 (pie-js room 0d437352): a new Playwright spec under packages/element/e2e passed its run, validate
failed it with TS6059 because the nearest tsconfig has `rootDir: src`, and the base never checks the e2e files.
Fixture: a src-rootDir tsconfig plus an e2e spec importing an e2e helper. The helper is run under node with the
project's own typescript (skipped where none is installed)."""
import glob
import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402

HELPER = conftest.REPO_ROOT + "/devtools-stacks/app-host-scripts/sk-validate-ts.cjs"


def _typescript():
    for pat in ("/mnt/mega/*/node_modules/typescript", "/mnt/mega/components/*/node_modules/typescript",
                "/usr/lib/node_modules/typescript", "/usr/local/lib/node_modules/typescript"):
        for p in sorted(glob.glob(pat)):
            if os.path.isfile(p + "/package.json"):
                return p
    return None


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _check(tmp_path, spec_body):
    ts = _typescript()
    if not ts or not shutil.which("node"):
        pytest.skip("no node / typescript on this host")
    proj = tmp_path / "proj"
    (proj / "node_modules").mkdir(parents=True)
    os.symlink(ts, proj / "node_modules" / "typescript")
    _write(proj / "tsconfig.json", json.dumps({"compilerOptions": {"rootDir": "src", "strict": True, "noEmit": True,
                                                                     "module": "esnext", "target": "es2022",
                                                                     "moduleResolution": "bundler", "skipLibCheck": True},
                                               "include": ["src"]}))
    _write(proj / "src/a.ts", "export const a: number = 1\n")
    _write(proj / "e2e/helpers.ts", "export function open(): string { return 'x' }\n")
    spec = proj / "e2e/multi.spec.ts"
    _write(spec, spec_body)
    req = {"root": str(proj), "groups": [{"tsconfig": str(proj / "tsconfig.json"), "files": [str(spec)], "vue": False}]}
    got = subprocess.run(["node", HELPER], env=dict(os.environ, SKV_SPEC=json.dumps(req)), capture_output=True, text=True, timeout=120)
    rows = [json.loads(ln) for ln in got.stdout.splitlines() if ln.startswith("{")]
    return next(r for r in rows if "file" in r), got


def test_a_spec_outside_the_rootdir_is_green_for_the_scope_error(tmp_path):
    row, got = _check(tmp_path, "import { open } from './helpers'\nexport const t: string = open()\n")
    assert row["status"] == "ok", (row, got.stderr)
    assert not any("6059" in e["msg"] or "6307" in e["msg"] for e in row["errors"])


def test_a_spec_outside_the_rootdir_is_red_for_a_real_type_error(tmp_path):
    row, got = _check(tmp_path, "import { open } from './helpers'\nexport const t: number = open()\n")
    assert row["status"] == "fail", (row, got.stderr)
    assert any("TS2322" in e["msg"] for e in row["errors"])
    assert not any("6059" in e["msg"] for e in row["errors"])


def test_the_helper_names_the_scope_codes_for_both_checkers():
    cjs = open(HELPER, encoding="utf-8").read()
    assert "SCOPE_CODES = new Set([6059, 6307])" in cjs and "m[4] === 'TS6059'" in cjs
