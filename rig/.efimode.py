# -*- coding: utf-8 -*-
"""When the form owns the language switch, a field should not draw its own.

The two modes were independent: turning on the form-level selector left every translatable input drawing its
own as well, so a form ended up with one switch at the top and N beside the fields. They mean the same thing,
and two controls for one decision is how a form gets edited half in one language.

So: in form-level mode an input's selector is off unless its schema asks for a position explicitly. The
override stays reachable — `languageSelectorPosition` in the schema, and `onInputLanguageChange` for the
field that really has to differ.

Also: the available languages fall back to a hardcoded `['en', 'uk']` here. The list belongs to the
application, so a caller's `langList` is used when it passes one — otherwise a third language would never
appear in any form.
"""
import io

PATH = "/opt/data/cloud/mega/Domains/components/vue-edit-form-inputs/src/composables/internal/inputProps.ts"
text = io.open(PATH, encoding="utf-8").read()

OLD = """    props.availableLanguages = schema.availableLanguages || ['en', 'uk'];
  }"""

NEW = """    props.availableLanguages = schema.availableLanguages
      || (Array.isArray(ctx.langList) && ctx.langList.length
        ? ctx.langList.map((l: any) => (typeof l === 'string' ? l : l.value))
        : ['en', 'uk']);

    // The form owns the switch: a field draws its own only if its schema names a position.
    if (ctx.isMultiLangMode && props.languageSelectorPosition === undefined) {
      props.languageSelectorPosition = 'none';
    }
  }"""

assert OLD in text, "the language block is not the one this patch knows"
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text.replace(OLD, NEW, 1))
print("inputProps.ts: per-field selector off in form-level mode, language list from the caller")
