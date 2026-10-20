# -*- coding: utf-8 -*-
"""The eleven lint errors `eslint --fix` cannot fix, each with the reason it is fixed this way.

`--fix` took efi from 27 errors to 7 and vbb from 61 to 4. What is left is not formatting, so each one is a
decision:

**vue-block-builder, `PriceCard.vue`** - `v-for` and `v-if` on the same element (`vue/no-use-v-if-with-v-for`).
The rule is right here and not pedantic: the `v-if` re-reads the item through `getData` by index on every
iteration, so the filter runs inside the loop it is filtering. A computed that returns the visible benefits
with their original index does the work once, and the template stops asking the store three times per row.

**vue-block-builder, `useProfileTrigger.ts` and `ImportModal.vue`** - empty functions
(`@typescript-eslint/no-empty-function`). Both are deliberate no-ops: the composable returns inert handles
when there is no browser or no Pinia, and the modal's `apply` prop defaults to doing nothing. A named `noop`
with a real body says that out loud, and the rule stops flagging what was never an oversight.

**vue-edit-form-inputs, seven `bootstrap-vue.vue` adapters** - `@ts-nocheck`
(`@typescript-eslint/ban-ts-comment`). Here the rule is wrong, and the file already explains why in a comment
above the directive: `vue-tsc`'s `GlobalComponents` augmentation is program-wide, so once bootstrap-vue-next's
types load through the sibling v3 adapter they retype the bare `<b-form-*>` tags in these v2 files against
incompatible prop shapes. Removing the directive would break `build:types` while changing nothing about the
runtime. So it becomes a scoped eslint override for exactly those files, carrying the same reason - which is
the honest way to disagree with a rule: narrowly, in writing, where the next reader will see it.
"""
import io
import re

EFI = "/mnt/mega/components/vue-edit-form-inputs"
VBB = "/mnt/mega/components/vue-block-builder"
changed = []


def edit(path, old, new, why):
    text = io.open(path, encoding="utf-8").read()
    if new in text:
        print("  already done: %s (%s)" % (path.split("/src/")[-1], why))
        return False
    if old not in text:
        print("  [!!] not found in %s: %r" % (path.split("/src/")[-1], old[:60]))
        return False
    io.open(path, "w", encoding="utf-8", newline="\n").write(text.replace(old, new, 1))
    changed.append(path)
    print("  %s: %s" % (path.split("/src/")[-1], why))
    return True


# ---------------------------------------------------------------- 1. PriceCard: one computed, not a filter
# inside the loop
edit(VBB + "/src/blocks/render/native/PriceCard.vue",
     """          <component
            :is="ui.listGroupItem"
            v-for="(benefit, index) in getData('main.benefits', [])"
            v-if="getData(`main.benefits.${index}.text`, '')"
            :key="index"
          >
            {{ getData(`main.benefits.${index}.text`, '') }}
          </component>""",
     """          <component
            v-for="benefit in visibleBenefits"
            :is="ui.listGroupItem"
            :key="benefit.index"
            class="pb-price-benefit"
          >
            {{ benefit.text }}
          </component>""",
     "the benefits are filtered once, in a computed, instead of per row inside the loop")

edit(VBB + "/src/blocks/render/native/PriceCard.vue",
     """        return { ui, ...block, displayPrice, displayPeriod };""",
     """        // A benefit with no text is a row the editor left blank; it must not render, and filtering it
        // in the template meant `v-if` inside `v-for` - the store was asked three times per row and the
        // linter was right to refuse it. The original index travels with the entry: it is the key, and it
        // is what the editor's own paths are built from.
        const visibleBenefits = computed(() => {
            const rows = block.getData('main.benefits', []) as unknown[];

            return rows
                .map((_, index) => ({
                    index,
                    text: block.getData(`main.benefits.${index}.text`, '') as string
                }))
                .filter((benefit) => Boolean(benefit.text));
        });

        return { ui, ...block, displayPrice, displayPeriod, visibleBenefits };""",
     "visibleBenefits computed added, with the original index kept")

# ---------------------------------------------------------------- 2. the two deliberate no-ops
edit(VBB + "/src/composables/useProfileTrigger.ts",
     """    if (!isBrowser || !getActivePinia()) {
        return { stop() {}, refresh() {} };
    }""",
     """    if (!isBrowser || !getActivePinia()) {
        return { stop: noop, refresh: noop };
    }""",
     "the SSR handles are a named no-op instead of two empty methods")

text = io.open(VBB + "/src/composables/useProfileTrigger.ts", encoding="utf-8").read()
if "const noop" not in text:
    match = re.search(r"^(export function useProfileTrigger)", text, re.M)
    if match:
        note = ("/**\n"
                " * Deliberately inert, not unimplemented: without a browser or a Pinia instance there is no\n"
                " * polling to stop and nothing to re-evaluate, and the caller should not have to know that.\n"
                " */\n"
                "const noop = (): void => undefined;\n\n")
        io.open(VBB + "/src/composables/useProfileTrigger.ts", "w", encoding="utf-8",
                newline="\n").write(text[:match.start()] + note + text[match.start():])
        print("  useProfileTrigger.ts: noop defined with the reason it exists")

edit(VBB + "/src/editor/ImportModal.vue",
     """        apply: {
            type: Function,
            default: () => () => {}
        }""",
     """        apply: {
            // A modal opened without a handler should close quietly rather than throw: the default is a
            // no-op on purpose, and naming it says so.
            type: Function,
            default: (): (() => void) => noop
        }""",
     "the apply default is a named no-op")

text = io.open(VBB + "/src/editor/ImportModal.vue", encoding="utf-8").read()
if "const noop" not in text:
    match = re.search(r"^(export default defineComponent\()", text, re.M)
    if match:
        io.open(VBB + "/src/editor/ImportModal.vue", "w", encoding="utf-8", newline="\n").write(
            text[:match.start()] + "const noop = (): void => undefined;\n\n" + text[match.start():])
        print("  ImportModal.vue: noop defined")

# ---------------------------------------------------------------- 3. the scoped override for the v2 adapters
path = EFI + "/.eslintrc.js"
text = io.open(path, encoding="utf-8").read()
if "bootstrap-vue.vue" in text:
    print("  the adapter override is already there")
else:
    override = """    {
      // The bootstrap-vue **v2** adapters carry `@ts-nocheck`, and it is not laziness: `vue-tsc`'s
      // `GlobalComponents` augmentation is program-wide, so as soon as bootstrap-vue-next's types load
      // through the sibling v3 adapter, the bare `<b-form-*>` tags in these files get retyped against
      // incompatible v3 prop shapes. Each file says this above its directive. Removing the directive
      // breaks `npm run build:types` and changes nothing at runtime, so the rule is switched off here and
      // nowhere else - `--ext .ts,.vue` still enforces it across the rest of `src`.
      files: ['src/components/inputs/*/adapters/bootstrap-vue.vue'],
      rules: {
        '@typescript-eslint/ban-ts-comment': 'off'
      }
    },
"""
    match = re.search(r"^(\s*)overrides:\s*\[\s*\n", text, re.M)
    if match:
        text = text[:match.end()] + override + text[match.end():]
    else:
        match = re.search(r"^(\s*)rules:\s*\{", text, re.M)
        if not match:
            raise SystemExit("  [!!] cannot find where to add overrides in .eslintrc.js")
        text = text[:match.start()] + "  overrides: [\n" + override + "  ],\n" + text[match.start():]
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    print("  .eslintrc.js: ban-ts-comment off for the seven v2 adapters, with the reason")

print("  files touched: %d" % len(set(changed)))
