"""The queue's door and the dispatcher ask ONE rule for "can this check be run": `measure.unmeasurable`.

2026-11-05: two pie-js tasks passed the readiness check and then never got a room, the dispatcher held them with `no_runner`:
the ADR task (a `grep -q ... && grep -q ...` chain) and the mobile-memory-budget task (`--project mobile`, which a component never runs).
The door now refuses both (`check_unmeasurable`) with the dispatcher's own words (`measure.unmeasurable_text`).
"""
import os

import conftest

import rigcore.common.measure as measure
import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as ready
import rigcore.onbase as onbase

PROJECT = "components/pie-js"
ADR_CHECK = ("grep -q 'ADR-2026-11-engine' docs/ARCHITECTURE-2026-09-29.md && grep -q 'ADR-2026-11-engine' docs/PROJECT-MAP.md "
             "&& grep -q 'opentype.js' docs/ADR-2026-11-engine.md")
MOBILE_CHECK = "npx playwright test --config packages/element/playwright.config.ts --project mobile mobile-memory-budget"
UNIT_CHECK = "npx vitest run packages/core/src/__tests__/adr-engine.test.ts"


def _task(check, **more):
    fields = [("id", "t-1"), ("project", PROJECT), ("acceptance", "the check passes: " + check), ("check", check)] + list(more.items())
    return taskfile.render_task(fields, "# T\n\nDo it.\n")


def _found(tmp_path, check, **more):
    return [item for item in ready.check_ready_text(str(tmp_path), _task(check, **more)) if item["code"] == "check_unmeasurable"]


def test_the_door_refuses_both_live_checks_with_the_dispatchers_words(tmp_path):
    for check, code in ((ADR_CHECK, "no_runner"), (MOBILE_CHECK, "no_runner")):
        found = _found(tmp_path, check)
        assert len(found) == 1 and ready.refusals(found), check
        bad = measure.unmeasurable(check, PROJECT)
        assert bad and bad[0] == code
        assert found[0]["detail"]["why"] == measure.unmeasurable_text(bad)
        # the dispatcher's hold sentence is the same text
        verdict = onbase.dispatch_verdict(PROJECT, str(tmp_path), _task(check), run=False)
        assert verdict[0] == "check_" + code and verdict[1] == found[0]["detail"]["why"]


def test_the_door_accepts_a_unit_spec_and_a_desktop_e2e(tmp_path):
    assert _found(tmp_path, UNIT_CHECK) == []
    assert _found(tmp_path, "npx playwright test --project desktop packages/element/e2e/small-screen-memory-budget.spec.ts") == []


def test_the_message_exists_in_both_languages():
    import json
    for language in ("en", "uk"):
        path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", language + ".json")
        with open(path, encoding="utf-8") as handle:
            text = json.load(handle)["panel.taskready.check_unmeasurable"]
        assert "{why}" in text
