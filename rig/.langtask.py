# -*- coding: utf-8 -*-
"""File the multilang UI question the owner raised, with what the component actually offers.

The answer turned out to be "EFI has both modes and we use the wrong one by default", which is a change in
three widget files rather than a feature request — so the task carries the exact props to pass.
"""
import io

PATH = "/opt/data/cloud/mega/Domains/libs/@foundation/docs/TASKS/foundation-ui-14-one-language-switch-per-form.md"

TEXT = """---
id: foundation-ui-14-one-language-switch-per-form
project: libs/@foundation
source: owner-report
severity: minor
evidence:
  - "EFI renders a form-level selector already: components/vue-edit-form-inputs/src/components/EditFormInputs.vue:11 `<language-selector v-if=\\"resolvedIsMultiLang\\" position=\\"top\\">`"
  - "it is off in our forms: libs/@foundation/app-widgets/modal-edit-form/Index.vue passes only `:options=\\"{ isFlatten: true }\\"` and `:locale`, never `isMultiLang` or `langList` (useResolvedProps.ts:35 reads exactly those)"
  - "so every input the backend marks `multi_lang` renders its own selector, default position 'append' (useMultiLang.ts:41, inputs/text/adapters/bootstrap-vue.vue:70)"
  - "the language list then falls back to EFI's hardcoded [en, uk] (useResolvedProps.ts:52), not the application's locales"
  - "kontrl's tariff form has two such fields (title, description) — two switchers; the settings form has more"
acceptance: "a form with N translatable fields shows one language switch, not N; the list of languages comes from the application's i18n locales; switching it changes every translatable field at once; kontrl and vicus both build and their suites stay green"
generated_by: owner-report
---

# One language switch per form, not one per field

EFI supports both shapes and we are on the wrong one by default:

* **form-level** — `isMultiLang` (or `options.isMultiLang`) renders one selector at the top, and every
  translatable input receives `currentLang` and `availableLanguages` from it
  (`inputKeyUtils.ts:78`);
* **per-input** — an input whose schema carries `multiLang` renders its own selector, positioned by
  `languageSelectorPosition`, which defaults to `append`.

Our shared widgets pass neither `isMultiLang` nor `langList`, so the first mode never turns on and the second
fires once per field. On a form with two translatable fields that is two controls that must be kept in sync
by the person using them: nothing on the screen says which language the form as a whole is in, and a record
saved with the title edited in Ukrainian and the description still in English looks identical to a correct
one.

## What to change

In `modal-edit-form`, `side-edit-form` and `edit-page`:

* pass `:is-multi-lang="true"` when the schema has at least one translatable input (derive it, so a form
  without them shows nothing);
* pass `:lang-list` from the application's configured locales instead of letting EFI fall back to `[en, uk]`
  — this is also what makes a third language appear everywhere at once;
* set the per-input `languageSelectorPosition` to `none` while the form-level switch is shown, so the
  control exists exactly once. EFI keeps `onInputLanguageChange` for the case where one field really has to
  differ, and that stays available rather than being the default.

The backend keeps declaring `multi_lang` per input — that is the data question ("which fields are
translatable") and it is answered in the right place. This task is only about the control that edits them.
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("wrote", PATH.rsplit("/", 1)[-1])
