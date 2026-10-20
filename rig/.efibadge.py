# -*- coding: utf-8 -*-
"""Mark a translatable field on its label (efi-05).

With a form-level switch, nothing on a field says whether it follows that switch: on the tariff form `title`
and `description` carry languages and `identifier` does not, and all three look identical. The component
already knows which is which — it just never showed it.

The badge names the language being edited, because that is the question it answers: "this field is
translated, and right now you are editing uk". It appears in both modes; in the per-field mode it sits beside
that field's own selector, which is redundant but harmless, and in the form-level mode it is the only sign.
"""
import io

ROOT = "/opt/data/cloud/mega/Domains/components/vue-edit-form-inputs/src/"

# 1. The label gets the badge.
path = ROOT + "components/EditFormInputs.vue"
text = io.open(path, encoding="utf-8").read()

OLD_LABEL = """            <span
              v-if="input.hasOverridesBelow && input.hasOverridesBelow.length > 0"
              class="pb-override-badge"
              :title="t('efi.overriddenOn') + ' ' + input.hasOverridesBelow.join(', ')"
            >●</span>
          </label>"""

NEW_LABEL = """            <span
              v-if="input.hasOverridesBelow && input.hasOverridesBelow.length > 0"
              class="pb-override-badge"
              :title="t('efi.overriddenOn') + ' ' + input.hasOverridesBelow.join(', ')"
            >●</span>
            <span
              v-if="isMultiLangInput(input)"
              class="efi-lang-badge"
              :title="t('efi.multiLangField')"
            >{{ languageOf(input) }}</span>
          </label>"""

assert OLD_LABEL in text, "the label block is not the one this patch knows"
text = text.replace(OLD_LABEL, NEW_LABEL, 1)

OLD_STYLE = """.efi-required { color: #b02a37; margin-left: 2px; font-weight: 700; cursor: help; }"""
NEW_STYLE = """.efi-required { color: #b02a37; margin-left: 2px; font-weight: 700; cursor: help; }
/* Quiet by design: it answers "is this field translated, and to which language am I typing" without
   competing with the label it sits next to. */
.efi-lang-badge {
  margin-left: 6px; padding: 0 5px; border-radius: 3px; cursor: help;
  font-size: 0.72em; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase;
  color: #4b5563; background: #eef2f7; border: 1px solid #dde3ec; vertical-align: middle;
}"""

assert OLD_STYLE in text, "the style block is not the one this patch knows"
text = text.replace(OLD_STYLE, NEW_STYLE, 1)

io.open(path, "w", encoding="utf-8", newline="\n").write(text)
print("EditFormInputs.vue: badge rendered on the label")

# 2. The two helpers the template needs.
path = ROOT + "composables/useEditFormInputs.ts"
text = io.open(path, encoding="utf-8").read()

OLD_RETURN = """    getInputProps, getInputData, isVisible,"""
NEW_RETURN = """    isMultiLangInput, languageOf,
    getInputProps, getInputData, isVisible,"""

HELPERS = """
  /**
   * Does this input carry languages? Either the form is in multilang mode and the field declares itself
   * translatable, or the field declares it on its own (`options.multi_lang` from the backend arrives as
   * `multiLang` after the snake-to-camel pass in `internal/inputProps`).
   */
  const isMultiLangInput = (input: any): boolean => {
    const schema = input && input.schema ? input.schema : {};
    const declared = schema.multiLang === true
      || !!(schema.options && (schema.options.multi_lang === true || schema.options.multiLang === true));

    return declared;
  };

  /** The language this field is being edited in: its own override if it has one, otherwise the form's. */
  const languageOf = (input: any): string => {
    const key = input && input.getKey ? input.getKey() : '';
    const own = key ? inputLanguages.value[key] : '';

    return String(own || currentLang.value || '');
  };
"""

assert OLD_RETURN in text, "the return block is not the one this patch knows"
marker = "  const langApi = createLanguageApi(currentLang, inputLanguages);"
assert marker in text, "the language api line is not where expected"
text = text.replace(marker, marker + "\n" + HELPERS, 1)
text = text.replace(OLD_RETURN, NEW_RETURN, 1)

io.open(path, "w", encoding="utf-8", newline="\n").write(text)
print("useEditFormInputs.ts: isMultiLangInput/languageOf added and returned")

# 3. The string, in both languages the component ships with.
path = ROOT + "composables/useFormI18n.ts"
text = io.open(path, encoding="utf-8").read()
pairs = [
    ("    'efi.required': 'Required field',",
     "    'efi.required': 'Required field',\n    'efi.multiLangField': 'This field is translated — the badge shows the language being edited',"),
    ("    'efi.required': 'Обов\\'язкове поле',",
     "    'efi.required': 'Обов\\'язкове поле',\n    'efi.multiLangField': 'Поле перекладається — на мітці мова, яку зараз редагуєте',"),
]
for old, new in pairs:
    if old not in text:
        print("MISS i18n:", old[:40])
        continue
    text = text.replace(old, new, 1)
io.open(path, "w", encoding="utf-8", newline="\n").write(text)
print("useFormI18n.ts: efi.multiLangField added")
