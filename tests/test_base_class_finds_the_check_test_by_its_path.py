"""A php check names its test file itself: the rig finds it from the check command, whether or not the task's `files:` lists it
(kontrl-e2e-61 stage s3: `files:` one e2e spec, `check:` a php test that is one `markTestSkipped`; the verdict was `unknown`, nothing ran on the base,
13 rooms were sent at a check that was green before any work)."""
import json
import os
import subprocess

import rigcore.common.checkplan as plan
import rigcore.common.measure as measure
import rigcore.onbase as onbase

PHP_TEST = "tests/Feature/KontrlE2e61SixFeatureSpecsRedTest.php"
CHECK = "php artisan test " + PHP_TEST
UNRELATED = ["tests/e2e/map-picker.spec.ts"]


def test_specs_of_returns_the_php_path_from_the_check_itself():
    assert measure.specs_of(CHECK, UNRELATED) == [PHP_TEST]
    assert measure.specs_of(CHECK, UNRELATED + [PHP_TEST]) == [PHP_TEST]          # listed in files: the same answer


def test_the_step_keeps_the_path_but_sk_run_still_gets_only_the_filter():
    steps, _why = plan.plan_check(CHECK)
    assert steps[0]["spec_path"] == PHP_TEST and steps[0]["args"] == {"filter": "KontrlE2e61SixFeatureSpecsRedTest"}


def test_base_class_is_existing_or_creates_by_the_check_path_alone():
    assert measure.base_class(CHECK, UNRELATED, lambda path: True, "split") == measure.CLASS_EXISTING
    assert measure.base_class(CHECK, UNRELATED, lambda path: path != PHP_TEST, "split") == measure.CLASS_CREATES
    assert measure.base_class(CHECK, UNRELATED + [PHP_TEST], lambda path: True, "split") == measure.CLASS_EXISTING


def test_a_filter_only_php_check_is_still_found_among_files():
    assert measure.base_class("php artisan test --filter=XTest", ["tests/Feature/XTest.php"], lambda path: True) == measure.CLASS_EXISTING
    assert measure.base_class("php artisan test --filter=XTest", UNRELATED, lambda path: True) == measure.CLASS_UNKNOWN


def test_existing_on_base_names_the_php_test_for_the_doors_a_task_comes_in_by():
    assert measure.existing_on_base(CHECK, UNRELATED, lambda path: True) == [PHP_TEST]
    assert measure.existing_on_base(CHECK, UNRELATED, lambda path: True, expect="red") == []


def _run(monkeypatch, state, said):
    monkeypatch.setattr(onbase, "run_steps", lambda steps, app, worktree="", timeout=0: (state, "", said))
    return onbase.red_on_base("kontrl", CHECK)


def test_a_green_php_check_on_the_base_is_green_so_the_dispatch_is_held(monkeypatch):
    state, _line = _run(monkeypatch, onbase.GREEN, "Tests:    1 passed (1 assertions)\n")
    assert state == onbase.GREEN


def test_a_php_test_made_only_of_mark_test_skipped_measures_nothing(monkeypatch):
    said = "   WARN  Tests/Feature/KontrlE2e61SixFeatureSpecsRedTest\n  - it is skipped\n\n  Tests:    1 skipped (0 assertions)\n"
    state, line = _run(monkeypatch, onbase.GREEN, said)
    assert state == onbase.UNMEASURED and line


def test_a_red_php_check_that_reported_a_test_stays_red(monkeypatch):
    state, _line = _run(monkeypatch, onbase.RED, "Tests:    1 failed, 2 passed (3 assertions)\n")
    assert state == onbase.RED


# ---------------------------------------------------------------- the dispatcher's own verdict, on a real repository

def _repo(tmp_path):
    root = tmp_path / "projects" / "kontrl"
    for rel, text in (("artisan", "#!/usr/bin/env php\n"), (PHP_TEST, "<?php // markTestSkipped\n"),
                      ("composer.json", json.dumps({"require": {"laravel/framework": "11"}, "require-dev": {"phpunit/phpunit": "11"}}))):
        os.makedirs(os.path.dirname(str(root / rel)), exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t\nt", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + args, check=True, capture_output=True)
    return str(root)


def _task():
    return ("---\nid: kontrl-e2e-61-s3\nproject: kontrl\nseverity: major\nfiles: %s\ncheck: %s\nacceptance: 'it works'\n---\n\n# s3\n"
            % (UNRELATED[0], CHECK))


def test_the_dispatcher_holds_a_task_whose_php_check_is_green_on_the_base(tmp_path, monkeypatch):
    monkeypatch.setattr(onbase._serverkit, "sk_call", lambda tool, args, timeout=0: {"exit_code": 0, "output": "Tests:    1 passed (1 assertions)"})
    code, why, _mark = onbase.dispatch_verdict("kontrl", _repo(tmp_path), _task(), {}, True)
    assert code == "check_green_on_base" and "green on the base" in why


def test_the_dispatcher_calls_an_all_skipped_php_check_unmeasured(tmp_path, monkeypatch):
    monkeypatch.setattr(onbase._serverkit, "sk_call", lambda tool, args, timeout=0: {"exit_code": 0, "output": "Tests:    1 skipped (0 assertions)"})
    code, _why, _mark = onbase.dispatch_verdict("kontrl", _repo(tmp_path), _task(), {}, True)
    assert code == "check_base_unmeasured"
