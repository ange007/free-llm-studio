# -*- coding: utf-8 -*-
"""Two tasks for the multilang control, with the rule the owner set and the numbers behind it.

The rule is "most of the *text* fields are translated" — not "at least one field" (which would put a
form-level switch on a form that merely has a translatable name) and not "all fields" (a form is full of
switches, numbers and dates that have no language). Measured across every admin form in both applications,
that rule separates them cleanly: tariffs and settings on one side, users and content on the other.

The badge is the second half and belongs in EFI: whichever mode a form is in, a field that carries languages
should say so next to its label.
"""
import io

WIRING = "/opt/data/cloud/mega/Domains/libs/@foundation/docs/TASKS/foundation-ui-14-one-language-switch-per-form.md"
BADGE = "/opt/data/cloud/mega/Domains/components/vue-edit-form-inputs/docs/TASKS/efi-05-multilang-badge.md"

WIRING_TEXT = """---
id: foundation-ui-14-one-language-switch-per-form
project: libs/@foundation
source: owner-report
severity: minor
evidence:
  - "EFI already renders a form-level selector: vue-edit-form-inputs/src/components/EditFormInputs.vue:11 `<language-selector v-if=\\"resolvedIsMultiLang\\" position=\\"top\\">`, and it feeds currentLang/availableLanguages to every translatable input (inputKeyUtils.ts:78)"
  - "our widgets never turn it on: modal-edit-form/Index.vue passes only `:options=\\"{ isFlatten: true }\\"` and `:locale`; useResolvedProps.ts:35 reads `isMultiLang` / `options.isMultiLang`, neither of which arrives"
  - "so each input marked `multi_lang` draws its own selector (default position 'append', useMultiLang.ts:41)"
  - "share of translatable *text* fields per form, measured 2026-09-07: vicus settings 1/1, vicus tariffs 3/4, kontrl tariffs 2/3, kontrl settings 2/3, foundation tariffs 2/3 — and users, blog, FAQ, their categories: 0"
  - "blog and FAQ are not multilang forms at all: they store one row per language (`lang` column, Blog/Models/Blog.php:56), so nothing on those forms has a language switch to begin with"
  - "the language list falls back to EFI's hardcoded [en, uk] (useResolvedProps.ts:52) instead of the application's locales — in both modes"
acceptance: "a form where most text fields are translatable shows exactly one language switch and no per-field ones; a form below that share keeps the per-field switches; the languages come from the application's locales in both modes; kontrl and vicus build and their suites stay green"
generated_by: owner-report
---

# One switch when the form is mostly translated, per-field when it is not

The rule, as the owner put it: **if most of the text fields are translated, one switch for the whole form**.
Not "at least one field" — that would claim a form has languages because its name does. Not "all fields" —
a form is mostly switches, numbers and dates, and those have no language.

Counting only the text-carrying inputs (text, textarea, editor) separates our forms cleanly:

| form | translatable of text fields | control |
|---|---|---|
| vicus settings | 1 of 1 | one switch |
| vicus tariffs | 3 of 4 | one switch |
| kontrl tariffs | 2 of 3 | one switch |
| kontrl settings | 2 of 3 | one switch |
| users, blog, FAQ, categories | 0 | nothing to switch |

Blog and FAQ never appear on either side: they hold one row per language (`lang` column), so their forms have
no multilang fields at all.

## Shape

`modal-edit-form`, `side-edit-form` and `edit-page` compute the share from the schema they already have and
pass `is-multi-lang` to EFI when it is above half. A form that needs the opposite of the computed answer says
so explicitly in its own params (`formOptions: { multiLang: false }`), so the rule stays a default rather
than a law.

When the form-level switch is on, per-input selectors are set to `languageSelectorPosition: 'none'` — the
control exists exactly once. Which fields follow it is answered by the badge (see
`components/vue-edit-form-inputs` → `efi-05-multilang-badge`), not by a second selector.

## Separately, and in both modes

`langList` must come from the application's configured locales. Today EFI falls back to a hardcoded
`[en, uk]`, so a third language would not appear in any form until that fallback is passed over.
"""

BADGE_TEXT = """---
id: efi-05-multilang-badge
project: components/vue-edit-form-inputs
source: owner-report
severity: minor
evidence:
  - "with a form-level switch there is nothing on a field that says whether it follows that switch: the tariff form has `title` and `description` translated and `identifier` not, and all three look identical"
  - "the component already knows: `multiLang` reaches every input adapter (inputs/text/adapters/bootstrap-vue.vue:4) and the form-level mode passes it through inputKeyUtils.ts:78"
  - "today the only sign a field is translatable is its own selector — which is exactly what the form-level mode removes"
acceptance: "a translatable field shows a marker next to its label in both modes (per-field and form-level); a non-translatable field shows nothing; the marker names the language being edited; vitest stays green (80 files / 1243 tests) and the vue2 suite too (596 passed)"
generated_by: owner-report
---

# A translatable field should say so next to its label

Whichever mode the form is in, the label is where a person looks to know what a field is. In the per-field
mode the selector itself is the sign; in the form-level mode that sign disappears, and a form where two of
three text fields follow the switch looks like a form where all three do — or none.

So: a small marker on the label of every input that carries languages, in both modes. It should say which
language is currently being edited, because that is the question the marker is answering — "this field is
translated, and right now you are editing `uk`".

## Boundary

The marker only. Not the language list, not the switch position, not the per-input override — those are
wired by the consumer (`libs/@foundation` → `foundation-ui-14-one-language-switch-per-form`).
"""

for path, text in ((WIRING, WIRING_TEXT), (BADGE, BADGE_TEXT)):
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    print("wrote", path.rsplit("/", 1)[-1])
