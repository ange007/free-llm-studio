# -*- coding: utf-8 -*-
"""Correct the rule in the multilang task: the form declares it, it is not derived from the field count.

My first version said "turn the form-level switch on when at least one field is translatable". The owner
rejected that, and rightly: a tariff form has twenty fields of which two are text — there a switch per field
is the honest control, because the form is not a translation form. A blog post or a FAQ entry is the
opposite: everything on it is the same text in another language, and then one switch for the form is better
than five identical ones.

So the flag is a property of the form, declared where the form is configured.
"""
import io

PATH = "/opt/data/cloud/mega/Domains/libs/@foundation/docs/TASKS/foundation-ui-14-one-language-switch-per-form.md"

TEXT = """---
id: foundation-ui-14-one-language-switch-per-form
project: libs/@foundation
source: owner-report
severity: minor
evidence:
  - "EFI already renders a form-level selector: components/vue-edit-form-inputs/src/components/EditFormInputs.vue:11 `<language-selector v-if=\\"resolvedIsMultiLang\\" position=\\"top\\">`, and it feeds currentLang/availableLanguages to every translatable input (inputKeyUtils.ts:78)"
  - "our widgets never turn it on: modal-edit-form/Index.vue passes only `:options=\\"{ isFlatten: true }\\"` and `:locale`; useResolvedProps.ts:35 reads `isMultiLang` / `options.isMultiLang`, neither of which arrives"
  - "so each input the backend marks `multi_lang` draws its own selector (default position 'append', useMultiLang.ts:41)"
  - "the language list falls back to EFI's hardcoded [en, uk] (useResolvedProps.ts:52) instead of the application's locales — in both modes"
acceptance: "a form declared as translated shows exactly one language switch and no per-field ones; a form that merely has a translatable field or two keeps the per-field switches; in both modes the languages come from the application's locales; kontrl and vicus build and their suites stay green"
generated_by: owner-report
---

# The form decides: one switch for a translated form, per-field for the rest

Two shapes exist in EFI and both are right — for different forms:

* **a translated form**: a blog post, a FAQ entry, a page — every field on it is the same content in another
  language. One switch at the top, and the whole form follows it.
* **a form with a translatable field or two**: the tariff form has twenty inputs of which `title` and
  `description` are text. A switch at the top would claim the whole form has languages, which is false; the
  per-field control says exactly what is translatable and where.

The rule is therefore **not** "at least one multilang field" — that would put the wrong control on the tariff
form. It is a property of the form, declared where the form is configured.

## Shape

The view that configures the table or the page says so:

```js
params: {
    endpoint: 'admin/blog',
    formOptions: { multiLang: true },   // this form is the same record in several languages
}
```

`universal-table` passes `formOptions` into `modal-edit-form` (and `side-edit-form` / `edit-page` take the
same prop), which forwards it to EFI as `is-multi-lang`. When it is on, the per-input selectors are set to
`languageSelectorPosition: 'none'`, so the control exists exactly once; when it is off, nothing changes from
today.

The alternative is to let the API declare it — `getInputs()` returns a flat list today
(`InputsBuilder::toArray`), so it would need an envelope (`inputs` + `form_options`) and a change in every
consumer. Worth doing if the flag should follow the schema rather than the screen, but it is a bigger change
and not required for the behaviour above.

## Separately, and in both modes

`langList` must come from the application's configured locales. Today EFI falls back to a hardcoded
`[en, uk]`, so a third language would not appear in any form until that fallback is passed over.
"""

io.open(PATH, "w", encoding="utf-8", newline="\n").write(TEXT)
print("rewrote", PATH.rsplit("/", 1)[-1])
