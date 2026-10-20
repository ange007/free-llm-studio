"""a-php-package-has-no-way-to-run-phpunit: `vendor/bin/phpunit <file>` for a PHP package (libs/php-foundation) is
a check the rig can measure - the plan, the kind/verb rule, and sk-run's own component verb list agree."""
import json
import os
import re

import conftest
import skrun_src
from test_check_measurable_before_dispatch import _mods, _src, _write

LIB = "libs/php-foundation"
CHECK = "vendor/bin/phpunit tests/Unit/Billing/Gateways/PaymentGatewayContractTest.php"


def _php_package(root, phpunit_xml=True):
    _write(root, "composer.json", json.dumps({"require-dev": {"phpunit/phpunit": "^11"}}))
    if phpunit_xml:
        _write(root, "phpunit.xml", "<phpunit/>")


def test_a_phpunit_check_on_a_php_package_is_measurable(tmp_path):
    measure, _onbase, plan = _mods()
    steps, why = plan.plan_check(CHECK)
    assert [s["tool"] for s in steps] == ["run_phpunit"] and steps[0]["args"] == {"filter": "PaymentGatewayContractTest"}, why
    _php_package(tmp_path)
    assert measure.unmeasurable(CHECK, LIB, measure.runner_facts(str(tmp_path))) is None
    assert measure.unmeasurable(CHECK, LIB) is None


def test_artisan_is_still_refused_for_a_package_and_a_js_package_has_no_phpunit(tmp_path):
    measure, _onbase, _plan = _mods()
    assert measure.unmeasurable("php artisan test tests/Feature/A.php", LIB)[0] == "verb_refused"
    _write(tmp_path, "package.json", "{}")
    assert measure.unmeasurable(CHECK, "components/pie-js", measure.runner_facts(str(tmp_path)))[0] == "runner_absent"


def test_sk_run_runs_phpunit_for_a_component_in_its_toolchain_container():
    sk = skrun_src.script()
    verbs = re.search(r"  case \"\$verb\" in\n    ([a-z0-9|-]+)\) : ;;\n    \*\) deny \"'\$app' is a component", sk).group(1)
    assert "phpunit" in verbs.split("|")
    body = sk.split("  phpunit)\n", 1)[1].split("  migrate-status)", 1)[0]
    assert 'tool_run "$app" php -d memory_limit=1G vendor/bin/phpunit --filter "$arg"' in body
    assert "--memory 2g" in body and 'is_component "$app"' in body
    # the room's tree has no vendor/: the one installed from its own lock is laid over it, read-only
    assert 'pv_dir:$wt_at/vendor:ro' in skrun_src.lib("tools")


def test_the_lib_worker_can_call_run_phpunit():
    table = json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands",
                                        "worker-tool-profiles.json")))
    assert "run_phpunit" in table["profiles"]["lib"]["serverkit"]
