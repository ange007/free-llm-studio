# -*- coding: utf-8 -*-
"""One language switch for a form that is mostly translated (foundation-ui-14).

The rule, as the owner set it: **if most of the text fields are translated, one switch for the whole form**.
Not "at least one" — that would claim the users form has languages because a name is text. Counting only the
text-carrying inputs separates our forms cleanly (measured 2026-09-07): vicus settings 1/1, vicus tariffs
3/4, kontrl tariffs 2/3, kontrl settings 2/3 — and users, blog, FAQ, categories: 0.

How, and why this way. EFI's `isMultiLang` **prop** renders the form-level selector and feeds every
translatable input from it; that is the supported path and the one its own tests use. The per-field selectors
are turned off by editing the schema we hand over — `language_selector_position: 'none'` — rather than by
flipping the component's internal mode, which is a different thing entirely: it changes how values are read
and written for every field, translatable or not, and 141 of EFI's tests say so.

A form that needs the opposite of the computed answer says so in its own params:
`formOptions: { multiLang: false }`.
"""
import io

ROOT = "/opt/data/cloud/mega/Domains/libs/@foundation/app-widgets/"

MIXIN_ADDITION = '''
        /**
         * Does this form belong to one record in several languages, or does it merely have a translatable
         * field or two? Counted over the text-carrying inputs only: a slug is text and is never translated,
         * so counting every input would answer a different question.
         */
        isMultiLangForm(): boolean {
            const declared = (this.formOptions || {}).multiLang;

            if (typeof declared === 'boolean') {
                return declared;
            }

            const texts = this.textInputs(this.inputs as any[]);

            if (!texts.length) {
                return false;
            }

            const translated = texts.filter((input: any) => this.isTranslatable(input)).length;

            return translated / texts.length > 0.5;
        },

        /** The application's languages, so a third one appears everywhere at once. */
        langList(): { value: string; text: string }[] {
            const i18n: any = (this as any).$i18n;
            const codes: string[] = (i18n && i18n.availableLocales) ? i18n.availableLocales : [];

            return codes.map((code) => ({ value: code, text: this.languageName(code) }));
        },

        /**
         * The schema as EFI should receive it: with the form-level switch on, a field must not draw its own
         * — one decision, one control. A field that names a position keeps it.
         */
        formSchema(): any[] {
            const inputs = (this.inputs || []) as any[];

            if (!this.isMultiLangForm) {
                return inputs;
            }

            return inputs.map((input: any) => this.withoutOwnLanguageSelector(input));
        },
'''

MIXIN_METHODS = '''
        /** Inputs that carry text, at any depth: those are the ones a language applies to. */
        textInputs(inputs: any[]): any[] {
            const carriers = ['text', 'textarea', 'editor', 'rich-editor'];
            const found: any[] = [];

            const walk = (items: any[]) => {
                (items || []).forEach((item: any) => {
                    if (!item || typeof item !== 'object') {
                        return;
                    }

                    if (carriers.indexOf(String(item.type)) !== -1) {
                        found.push(item);
                    }

                    // Columns, sections and tabs hold their children under a few different names.
                    ['items', 'inputs', 'columns', 'tabs'].forEach((key) => {
                        if (Array.isArray(item[key])) {
                            walk(item[key]);
                        }
                    });
                });
            };

            walk(inputs);

            return found;
        },

        isTranslatable(input: any): boolean {
            const options = (input && input.options) || {};

            return options.multi_lang === true || options.multiLang === true || input.multiLang === true;
        },

        withoutOwnLanguageSelector(input: any): any {
            if (!input || typeof input !== 'object') {
                return input;
            }

            const copy: any = Object.assign({}, input);

            if (this.isTranslatable(copy)) {
                const options = Object.assign({}, copy.options || {});

                if (options.language_selector_position === undefined
                    && options.languageSelectorPosition === undefined) {
                    options.language_selector_position = 'none';
                }

                copy.options = options;
            }

            ['items', 'inputs', 'columns', 'tabs'].forEach((key) => {
                if (Array.isArray(copy[key])) {
                    copy[key] = copy[key].map((child: any) => this.withoutOwnLanguageSelector(child));
                }
            });

            return copy;
        },

        languageName(code: string): string {
            const names: Record<string, string> = {
                en: 'English', uk: 'Українська', ru: 'Русский', ua: 'Українська',
            };

            return names[code] || String(code).toUpperCase();
        },
'''

# 1. The mixin gains the prop, the computeds and the helpers.
path = ROOT + "composables/editFormMixin.ts"
text = io.open(path, encoding="utf-8").read()

OLD_PROPS = """        data: {
            type: Object,
            required: false,
        },
    },"""
NEW_PROPS = """        data: {
            type: Object,
            required: false,
        },
        // `{ multiLang: true|false }` — an explicit answer for a form where the count below is wrong.
        formOptions: {
            type: Object,
            required: false,
            default: () => ({}),
        },
    },

    computed: {""" + MIXIN_ADDITION + """    },"""

assert OLD_PROPS in text, "the props block is not the one this patch knows"
text = text.replace(OLD_PROPS, NEW_PROPS, 1)

OLD_METHODS = """    methods: {
        closeSelf() {"""
NEW_METHODS = """    methods: {""" + MIXIN_METHODS + """
        closeSelf() {"""
assert OLD_METHODS in text, "the methods block is not the one this patch knows"
text = text.replace(OLD_METHODS, NEW_METHODS, 1)

io.open(path, "w", encoding="utf-8", newline="\n").write(text)
print("editFormMixin.ts: the rule, the language list and the schema pass-through")

# 2. The two widgets hand EFI the computed values.
for name in ("modal-edit-form", "side-edit-form"):
    path = ROOT + name + "/Index.vue"
    text = io.open(path, encoding="utf-8").read()
    old = """                    :schema="inputs\""""
    new = """                    :schema="formSchema"
                    :is-multi-lang="isMultiLangForm"
                    :lang-list="langList\""""
    if old not in text:
        old = """                        :schema="inputs\""""
        new = """                        :schema="formSchema"
                        :is-multi-lang="isMultiLangForm"
                        :lang-list="langList\""""
    if old not in text:
        print("MISS schema binding in", name)
        continue
    io.open(path, "w", encoding="utf-8", newline="\n").write(text.replace(old, new, 1))
    print(name + "/Index.vue: passes the form-level language props")
