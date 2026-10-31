"""rig-gate-2026-10-31-php-without-its-own-linter-gets-no-lint: no project the rooms work in configures a PHP linter, so `sk-run lint`
runs the rig's PHPStan level 0 there (sk_riglint), and the gate keeps only the findings the branch added against the canonical tree.
Live on 2026-10-31, 40 files of app/ each: kontrl 2 findings in 10 s, vicus 0 in 8 s."""
import os
import sys

import conftest

import rigcore.gate.validate as validate

SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
sys.path.insert(0, SCRIPTS)
import sk_riglint  # noqa: E402


def _lib(tmp_path, phar=True, neon=True):
    lib = tmp_path / "rig-lint"
    lib.mkdir()
    if phar:
        (lib / "phpstan.phar").write_text("phar")
    if neon:
        (lib / "rig-phpstan-default.neon").write_text("parameters:\n    level: 0\n")
    return str(lib)


def _project(tmp_path, name, vendor=True):
    root = tmp_path / name
    (root / "vendor").mkdir(parents=True)
    if vendor:
        (root / "vendor" / "autoload.php").write_text("<?php")
    return str(root)


def test_default_phpstan_runs_only_without_a_project_config(tmp_path):
    lib = _lib(tmp_path)
    root, canon = _project(tmp_path, "tree", vendor=False), _project(tmp_path, "canon")
    cmd = sk_riglint.phpstan_default(root, canon, None, "lint", lib=lib)
    assert cmd.startswith("php /rig-lint/phpstan.phar analyse -c /rig-lint/rig-phpstan-default.neon --autoload-file=vendor/autoload.php")
    assert "--error-format=raw" in cmd
    assert sk_riglint.phpstan_default(root, canon, os.path.join(root, "phpstan.neon"), "lint", lib=lib) == ""   # the project's own wins
    assert sk_riglint.phpstan_default(root, canon, None, "fix", lib=lib) == ""                                 # never a fixer
    assert sk_riglint.phpstan_default(root, canon, None, "validate", lib=lib) == ""
    nothing = _project(tmp_path, "bare", vendor=False)
    assert sk_riglint.phpstan_default(nothing, nothing, None, "lint", lib=lib) == ""                          # nothing to autoload
    no_phar = tmp_path / "no-phar"
    no_phar.mkdir()
    assert sk_riglint.phpstan_default(root, canon, None, "lint", lib=_lib(no_phar, phar=False)) == ""            # not installed yet


def test_sk_validate_tags_the_rig_default_and_mounts_its_lib():
    src = open(os.path.join(SCRIPTS, "sk-validate.py"), encoding="utf-8").read()
    assert "rig_cmd = sk_riglint.phpstan_default(root, canon, cfg, MODE)" in src
    assert "tool = sk_riglint.PHPSTAN_TAG" in src
    assert "extra_mounts=[(sk_riglint.LIB, sk_riglint.MOUNT)] if rig_cmd else ()" in src
    assert sk_riglint.PHPSTAN_TAG + ":" in validate.RIG_DEFAULT_TAGS


class _Sk:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, name, args, timeout=None):
        self.calls.append((name, args))
        return self.answer


OLD = {"path": "app/Old.php", "line": 40, "what": "phpstan(rig): Call to static method error() on an unknown class Log.  [phpstan(rig)]"}
NEW = {"path": "app/Old.php", "line": 52, "what": "phpstan(rig): Undefined variable: $user  [phpstan(rig)]"}
OWN = {"path": "app/Old.php", "line": 7, "what": "phpcs: Line exceeds 120 characters  [phpcs]"}
BASE_LINT = ("LINT kontrl (kontrl)\n"
             "WARN app/Old.php:38: phpstan(rig): Call to static method error() on an unknown class Log.  [phpstan(rig)]\n"
             "SUMMARY files=1 ok=0 fail=0 warn=1 skip=0 refused=0 time=9.10s\n")


def test_lint_keeps_only_findings_new_against_the_canonical_tree(monkeypatch):
    sk = _Sk({"output": BASE_LINT})
    monkeypatch.setattr(validate._serverkit, "sk_call", sk)
    assert validate._keep_new_default_findings("kontrl", [OLD, NEW, OWN]) == [NEW, OWN]
    assert sk.calls == [("lint_code", {"project": "kontrl", "paths": ["app/Old.php"], "ref": ""})]


def test_no_canonical_answer_keeps_every_finding_and_no_tag_asks_nothing(monkeypatch):
    sk = _Sk(None)
    monkeypatch.setattr(validate._serverkit, "sk_call", sk)
    assert validate._keep_new_default_findings("kontrl", [OLD, NEW]) == [OLD, NEW]
    sk.calls.clear()
    assert validate._keep_new_default_findings("kontrl", [OWN]) == [OWN]
    assert sk.calls == []
