"""`packspec.whole_suite` decides the project's whole suite from its own files and declaration, never from the directory it stands in
(2026-11-20, owner: the rig is published for people whose projects are not ours). Fixture trees: a php library with no artisan, a Laravel
app, a node package, a python project, and the same library under two different directory names."""
import json
import os

import rigcore.common.packspec as packspec


def tree(tmp_path, name, files):
    root = tmp_path / name
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return str(root)


def test_a_php_library_without_artisan_runs_phpunit_and_a_laravel_app_its_artisan_suite(tmp_path):
    lib = tree(tmp_path, "lib", {"composer.json": json.dumps({"name": "a/lib", "require-dev": {"phpunit/phpunit": "^10"}})})
    app = tree(tmp_path, "app", {"composer.json": json.dumps({"name": "a/app", "require": {"laravel/framework": "^11"}}), "artisan": "#!/usr/bin/env php\n",
                                 "phpunit.xml": "<phpunit/>"})
    assert packspec.whole_suite(lib) == "phpunit"
    assert packspec.whole_suite(app) == "tests"


def test_the_directory_name_never_decides(tmp_path):
    files = {"composer.json": json.dumps({"require-dev": {"phpunit/phpunit": "^10"}})}
    for name in ("libs/x", "components/x", "anything/else", "x"):
        assert packspec.whole_suite(tree(tmp_path, name, files)) == "phpunit", name
    app = {"composer.json": "{}", "artisan": "x"}
    assert packspec.whole_suite(tree(tmp_path, "libs/app", app)) == "tests"      # an app under a library-looking name is still an app


def test_a_php_tree_that_names_no_runner_has_no_whole_suite_and_a_node_package_has_unit(tmp_path):
    assert packspec.whole_suite(tree(tmp_path, "bare", {"composer.json": "{}"})) == ""
    assert packspec.whole_suite(tree(tmp_path, "pkg", {"package.json": json.dumps({"scripts": {"test": "vitest run"}})})) == "unit"


def test_a_python_project_has_no_whole_suite_unless_a_pack_declares_one(tmp_path):
    # Since 2026-11-25 the python310/312/313 packs declare one (their `unit` suite, pytest), so a python project gets it; a language with no
    # pack still has none.
    assert packspec.whole_suite(tree(tmp_path, "py", {"pyproject.toml": "[tool.pytest.ini_options]\n", "tests/test_a.py": "def test_a():\n    pass\n"})) == "unit"
    assert packspec.whole_suite(tree(tmp_path, "rb", {"Gemfile": "source 'https://rubygems.org'\n", "spec/a_spec.rb": "describe 1 do; end\n"})) == ""
