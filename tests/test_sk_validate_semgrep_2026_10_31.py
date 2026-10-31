"""rig-gate-2026-10-31-changed-files-get-no-security-pattern-check: sk-validate's lint mode adds the rig's own Semgrep rules as
warnings. Semgrep itself lives only on the app host; here its JSON is fixed text. The rules' own proof is `semgrep --test` there:
copy tests/semgrep/ and rig-semgrep-rules.yaml into one directory and run `/opt/rig-semgrep/bin/semgrep --test --metrics=off <dir>`
(12/12 on 2026-10-31; semgrep 1.183 trips over a rules file kept in another directory than its targets)."""
import json
import os
import re
import sys

import yaml

import conftest

SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
sys.path.insert(0, SCRIPTS)
import sk_semgrep  # noqa: E402

A, B = "/srv/p/app/A.php", "/srv/p/web/b.js"
ANSWER = {
    "results": [
        {"check_id": "usr.local.lib.rig-php-eval", "path": A, "start": {"line": 7, "col": 5},
         "extra": {"message": "eval() runs a string as PHP code.\n Call the code directly."}},
        {"check_id": "usr.local.lib.rig-js-html-from-variable", "path": B, "start": {"line": 3, "col": 1},
         "extra": {"message": "HTML written from a variable runs any script it holds (XSS)."}},
        {"check_id": "usr.local.lib.rig-php-eval", "path": "/elsewhere/C.php", "start": {"line": 1, "col": 1}, "extra": {"message": "x"}},
    ],
    "errors": [{"type": "Syntax error", "message": "could not parse\n web/c.ts"}],
}


def test_semgrep_json_becomes_warn_lines():
    hits, notes = sk_semgrep.parse(json.dumps(ANSWER), [A, B])
    assert hits == {A: [(7, 5, "rig-php-eval: eval() runs a string as PHP code. Call the code directly.")],
                    B: [(3, 1, "rig-js-html-from-variable: HTML written from a variable runs any script it holds (XSS).")]}
    assert notes == ["semgrep: could not parse web/c.ts"]
    assert sk_semgrep.parse("Traceback ...", [A]) == ({}, ["semgrep: відповідь не JSON"])


def test_semgrep_missing_is_a_note_not_a_failure(tmp_path):
    hits, notes, secs = sk_semgrep.run([A], str(tmp_path), exe=str(tmp_path / "no-semgrep"))
    assert (hits, secs) == ({}, 0.0)
    assert len(notes) == 1 and "не встановлено" in notes[0]


def test_a_semgrep_warning_keeps_what_the_projects_linter_said():
    eslint = ("warn", ["WARN web/b.js:2: no-undef  [eslint]"])
    semgrep = ("warn", ["WARN web/b.js:3:1: rig-js-html-from-variable: ...  [semgrep]"])
    assert sk_semgrep.merge(eslint, semgrep) == ("warn", eslint[1] + semgrep[1])
    assert sk_semgrep.merge(("ok", ["OK   web/b.js  [eslint]"]), semgrep) == semgrep
    assert sk_semgrep.merge(None, semgrep) == semgrep


def test_the_call_sends_nothing_and_reads_only_local_rules():
    args = sk_semgrep.argv("/opt/rig-semgrep/bin/semgrep", sk_semgrep.RULES, [A])
    assert "--metrics=off" in args and "--disable-version-check" in args and "--json" in args
    assert args[args.index("--config") + 1] == sk_semgrep.RULES and os.path.isfile(sk_semgrep.RULES)


def test_every_rule_warns_never_fixes_and_has_a_case_in_the_fixtures():
    rules = yaml.safe_load(open(sk_semgrep.RULES, encoding="utf-8"))["rules"]
    fixtures = "".join(open(os.path.join(conftest.REPO_ROOT, "tests", "semgrep", name), encoding="utf-8").read()
                       for name in os.listdir(os.path.join(conftest.REPO_ROOT, "tests", "semgrep")))
    assert len(rules) >= 12
    for rule in rules:
        assert rule["id"].startswith("rig-") and rule["severity"] == "WARNING" and "fix" not in rule, rule["id"]
        assert re.search(r"ruleid: %s\b" % re.escape(rule["id"]), fixtures), "no positive case for %s" % rule["id"]


def test_sk_validate_runs_semgrep_in_lint_mode_only():
    src = open(os.path.join(SCRIPTS, "sk-validate.py"), encoding="utf-8").read()
    assert "import sk_semgrep" in src
    assert 'if MODE == "lint" and sg_files:' in src
