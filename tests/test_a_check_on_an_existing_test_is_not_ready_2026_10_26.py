"""rig-dispatch-2026-10-26-a-check-on-an-existing-test-is-refused-at-the-door.

3 of 11 parked owner cards on 2026-10-26 sat 33-89 h as `check_green_on_base`: their `check:` ran a test file that already existed on the base
(vbb-editor-responsive-remap-hits-custom-bucket: src/__tests__/unit/core/responsive-setters.spec.ts "(extend)", a review task; the splitter's
pie-js-text-styles-...-s2 (packages/plugin-text/src/text-styles.test.ts) and efi-api-options-...-s1 (useEditFormInputs.spec.ts)). The
dispatcher measured them green before any work and parked them; nothing at the door or in the splitter said so. Two more
(efi-validation-errors-on-mount, efi-a11y-control-attributes) named `tests/vitest/<id>.spec.ts`, which the project's vitest never collects:
its root config re-exports tests/vitest/vitest.config.vue3.ts, whose `root` is that directory and whose `include` is `unit/**`,
`integration/vue3/**` - and the rig's own collector read only the re-exporting file and said "collected"."""
import importlib

import conftest

VUE3 = """import { defineConfig } from 'vite'
import path from 'path'
export default defineConfig({
  test: {
    root: path.resolve(__dirname),
    include: [
      'debug-test.ts',
      'unit/**/*.{test,spec}.{js,ts}',
      'integration/vue3/**/*.{test,spec}.{js,ts}'
    ],
    coverage: { include: ['../../src/**/*.{js,ts,vue}'] },
  },
})
"""
ROOT_CONFIG = "/// <reference types=\"vitest\" />\n// Root vitest config\nexport { default } from './tests/vitest/vitest.config.vue3'\n"


def _mods():
    conftest._reassert_rigcore_path_priority()
    collected = importlib.import_module("rigcore.common.collected")
    collected.forget()
    return importlib.import_module("rigcore.common.taskready"), collected, importlib.import_module("rigcore.split")


def _efi(tmp_path):
    for rel, text in {"package.json": "{}", "vitest.config.ts": ROOT_CONFIG, "tests/vitest/vitest.config.vue3.ts": VUE3,
                      "tests/vitest/unit/composables/useEditFormInputs.spec.ts": "", "src/composables/useEditFormInputs.ts": ""}.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(tmp_path)


def _codes(ready, root, check, **meta):
    meta = dict({"project": "components/vue-edit-form-inputs", "severity": "minor", "acceptance": "the spec passes", "check": check}, **meta)
    return [(f["code"], f["detail"].get("path")) for f in ready.check_ready(root, meta, "", split_above_h=6)]


def test_a_reexported_vitest_config_is_read_with_its_root(tmp_path):
    _ready, collected, _split = _mods()
    root = _efi(tmp_path)
    verdict, why = collected.collected_by_runner(root, "tests/vitest/efi-validation-errors-on-mount.spec.ts")
    assert verdict is False and "unit/**" in why and "tests/vitest/vitest.config.vue3.ts" in why
    assert collected.collected_by_runner(root, "tests/vitest/unit/composables/useEditFormInputs.typed.spec.ts")[0] is True


def test_a_check_on_an_existing_test_file_is_not_ready(tmp_path):
    ready, _collected, _split = _mods()
    root = _efi(tmp_path)
    spec = "tests/vitest/unit/composables/useEditFormInputs.spec.ts"
    assert _codes(ready, root, "npx vitest run " + spec) == [("check_on_base", spec)]


def test_a_check_that_says_it_is_red_on_the_base_is_ready(tmp_path):
    ready, _collected, _split = _mods()
    root = _efi(tmp_path)
    assert _codes(ready, root, "npx vitest run tests/vitest/unit/composables/useEditFormInputs.spec.ts", check_expect="red") == []


def test_a_check_on_a_new_collected_test_is_ready(tmp_path):
    ready, _collected, _split = _mods()
    root = _efi(tmp_path)
    assert _codes(ready, root, "npx vitest run tests/vitest/unit/composables/useEditFormInputs.typed.spec.ts") == []


def test_a_check_on_a_test_the_runner_never_collects_is_not_ready(tmp_path):
    ready, _collected, _split = _mods()
    root = _efi(tmp_path)
    spec = "tests/vitest/efi-a11y-control-attributes.spec.ts"
    assert _codes(ready, root, "npx vitest run " + spec) == [("check_not_collected", spec)]


def test_a_task_without_a_check_field_is_not_asked(tmp_path):
    ready, _collected, _split = _mods()
    root = _efi(tmp_path)
    meta = {"project": "components/vue-edit-form-inputs", "severity": "minor", "acceptance": "tests/vitest/unit/composables/useEditFormInputs.spec.ts passes"}
    assert ready.check_ready(root, meta, "", split_above_h=6) == []


def test_the_catalogue_words_both_new_findings():
    import json
    import os
    for lang in ("en", "uk"):
        with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", lang + ".json"), encoding="utf-8") as fh:
            words = json.load(fh)
        for code in ("check_on_base", "check_not_collected"):
            assert "{path}" in words["panel.taskready." + code]


def _plan(check, files, new):
    return {"stages": [{"slug": "typed-composable", "title": "t", "files": files, "new_files": new, "check": check, "acceptance": "the spec passes",
                        "steps": ["write the spec useEditFormInputs.typed.spec.ts", "type the composable"]},
                       {"slug": "second-stage", "title": "t", "files": ["src/composables/useEditFormInputs.ts"], "new_files": [],
                        "check": "npm test", "acceptance": "green", "steps": ["do it"]}]}


def test_the_splitter_refuses_a_stage_measured_by_a_test_on_the_base(tmp_path):
    _ready, _collected, split = _mods()
    root = _efi(tmp_path)
    old = "tests/vitest/unit/composables/useEditFormInputs.spec.ts"
    exists = lambda p: (tmp_path / p).is_file()
    isdir = lambda p: (tmp_path / p).is_dir()
    bad = split.validate_plan(_plan("npx vitest run " + old, ["src/composables/useEditFormInputs.ts", old], []), "components/vue-edit-form-inputs",
                              [], exists, isdir)
    assert any(p.startswith("stage 1: its check runs %s, which already exists on the base" % old) for p in bad), bad
    new = "tests/vitest/unit/composables/useEditFormInputs.typed.spec.ts"
    good = split.validate_plan(_plan("npx vitest run " + new, ["src/composables/useEditFormInputs.ts"], [new]), "components/vue-edit-form-inputs",
                               [], exists, isdir)
    assert not any("already exists on the base" in p for p in good), good


def test_a_stage_the_rule_points_at_an_existing_test_of_a_red_whole_check_says_it_is_red():
    _ready, _collected, split = _mods()
    stage = {"slug": "a-spec", "title": "a", "files": ["tests/e2e/a.spec.ts"], "new_files": [], "check": "e2e kontrl", "acceptance": "a passes",
             "steps": ["fix a.spec.ts"]}
    fixed = split._repair_stage(stage, True, "kontrl", lambda p: True)
    assert fixed["check"] == "npx playwright test tests/e2e/a.spec.ts" and fixed["check_expect"] == "red"
    new = split._repair_stage(dict(stage, files=[], new_files=["tests/e2e/a.spec.ts"]), True, "kontrl", lambda p: False)
    assert new["check"] == "npx playwright test tests/e2e/a.spec.ts" and "check_expect" not in new
