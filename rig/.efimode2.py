# -*- coding: utf-8 -*-
"""Make the props builder see the mode the form is actually in.

`isMultiLangMode` was read from `mergedOptions.schemaParser.isMultiLang`, which the component never sets — so
inside the props builder the answer was always "per-field", even while the form-level selector was rendering
at the top. The two halves of the feature disagreed about which mode they were in.

Both the mode and the language list are now refs the component keeps in step with its own computed props, so
a schema that arrives late (the usual case: the form is opened, then the inputs load) is handled correctly.
"""
import io

ROOT = "/opt/data/cloud/mega/Domains/components/vue-edit-form-inputs/src/"

# 1. The composable owns the state.
path = ROOT + "composables/useEditFormInputs.ts"
text = io.open(path, encoding="utf-8").read()

OLD_LANG = "  const currentLang = ref('en');"
NEW_LANG = """  const currentLang = ref('en');
  // Kept in step by the component with its own resolved props: a form may declare the mode, and the schema
  // it applies to often arrives after the form is open.
  const isMultiLangMode = ref<boolean>(!!mergedOptions.schemaParser?.isMultiLang);
  const langList = ref<any[]>(Array.isArray(mergedOptions.langList) ? mergedOptions.langList : []);"""
assert OLD_LANG in text, "currentLang declaration not found"
text = text.replace(OLD_LANG, NEW_LANG, 1)

OLD_CTX = """  const propsCtx = () => ({
    isMultiLangMode: !!mergedOptions.schemaParser?.isMultiLang,
    currentLang: currentLang.value,
    inputLanguages: inputLanguages.value
  });"""
NEW_CTX = """  const propsCtx = () => ({
    isMultiLangMode: isMultiLangMode.value,
    langList: langList.value,
    currentLang: currentLang.value,
    inputLanguages: inputLanguages.value
  });"""
assert OLD_CTX in text, "propsCtx not found"
text = text.replace(OLD_CTX, NEW_CTX, 1)

OLD_VALUE_CTX = """  const valueCtx = () => ({
    isMultiLangMode: !!mergedOptions.schemaParser?.isMultiLang,"""
NEW_VALUE_CTX = """  const valueCtx = () => ({
    isMultiLangMode: isMultiLangMode.value,"""
assert OLD_VALUE_CTX in text, "valueCtx not found"
text = text.replace(OLD_VALUE_CTX, NEW_VALUE_CTX, 1)

OLD_API = "    currentLang, inputLanguages,\n    isValid: computed"
NEW_API = "    currentLang, inputLanguages, isMultiLangMode, langList,\n    isValid: computed"
assert OLD_API in text, "the api block is not the one this patch knows"
text = text.replace(OLD_API, NEW_API, 1)

io.open(path, "w", encoding="utf-8", newline="\n").write(text)
print("useEditFormInputs.ts: mode and language list are refs the component drives")

# 2. The type gains the field.
path = ROOT + "composables/internal/inputProps.ts"
text = io.open(path, encoding="utf-8").read()
OLD_TYPE = """export interface GetInputPropsCtx {
  isMultiLangMode: boolean
  currentLang: string
  inputLanguages: Record<string, string>
}"""
NEW_TYPE = """export interface GetInputPropsCtx {
  isMultiLangMode: boolean
  currentLang: string
  inputLanguages: Record<string, string>
  // The application's languages, when the caller passes them; otherwise the component's own default.
  langList?: any[]
}"""
assert OLD_TYPE in text, "the ctx type is not the one this patch knows"
io.open(path, "w", encoding="utf-8", newline="\n").write(text.replace(OLD_TYPE, NEW_TYPE, 1))
print("inputProps.ts: ctx declares langList")

# 3. The component keeps them in step.
path = ROOT + "components/EditFormInputs.vue"
text = io.open(path, encoding="utf-8").read()
OLD_SYNC = """    // If outer EFI provides a currentLang ref, sync ours to it (and back via watcher)."""
NEW_SYNC = """    // The mode and the language list live in the composable; keep them equal to what this component
    // resolved from its props, so the props builder and the rendered selector never disagree.
    watchEffect(() => {
      if (composable.isMultiLangMode) {
        composable.isMultiLangMode.value = resolvedIsMultiLang.value;
      }

      if (composable.langList) {
        composable.langList.value = resolvedLangList.value;
      }
    });

    // If outer EFI provides a currentLang ref, sync ours to it (and back via watcher)."""
assert OLD_SYNC in text, "the sync comment is not where expected"
text = text.replace(OLD_SYNC, NEW_SYNC, 1)

if "watchEffect" not in text.split("<script")[1].split("export default")[0]:
    text = text.replace("import { ", "import { watchEffect, ", 1)

io.open(path, "w", encoding="utf-8", newline="\n").write(text)
print("EditFormInputs.vue: mode/list kept in step")
